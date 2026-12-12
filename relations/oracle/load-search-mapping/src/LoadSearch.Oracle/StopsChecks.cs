using System.Text.Json;
using LoadSearch.Application;

namespace LoadSearch.Oracle;

static class StopsChecks
{
    public static int Run()
    {
        var input = new LoadSearchInput(
            [
                new() { Id = "Z", CustomerId = "C", EquipmentId = "E" },
                new() { Id = "B", CustomerId = "C", EquipmentId = null },
                new() { Id = "A", CustomerId = "D", EquipmentId = null }
            ],
            [new() { Id = "D", Name = "Delta" }, new() { Id = "C", Name = "Cedar" }],
            [new() { Id = "E", Number = "777", EquipmentType = "Van" }])
        {
            Stops =
            [
                new("A", "Z", 9), new("A", "B", 2), new("C", "Z", 1),
                new("X", "outside", 0), new("B", "Z", 1), new("D", "B", -2)
            ]
        };

        var outcome = new LoadSearchService().Execute(input);
        var rows = outcome.Results;
        var valid = outcome.Succeeded && outcome.Failure is null && rows.Count == 3;
        var checks = new Dictionary<string, bool>(StringComparer.Ordinal)
        {
            ["LSM-STOPS-001"] = valid && rows.Select(row => row.LoadId).SequenceEqual(["Z", "B", "A"]),
            ["LSM-STOPS-002"] = valid && rows[0].Stops is { } first && first.Select(stop => (stop.Id, stop.Sequence))
                .SequenceEqual([("B", 1), ("C", 1), ("A", 9)]),
            ["LSM-STOPS-003"] = valid && rows[1].Stops is { } second && second.Select(stop => (stop.Id, stop.Sequence))
                .SequenceEqual([("D", -2), ("A", 2)]),
            ["LSM-STOPS-004"] = valid && rows[2].Stops is { Count: 0 },
            ["LSM-STOPS-005"] = valid && rows[0].EquipmentType == "Van" && rows[0].EquipmentNumber == "777"
                && rows[1].EquipmentType is null && rows[1].EquipmentNumber is null
                && new CustomerLoadSummaryService().Summarize(rows).SequenceEqual(
                    [new("Z", "Cedar"), new("B", "Cedar"), new("A", "Delta")])
        };

        Console.WriteLine(JsonSerializer.Serialize(checks));
        return checks.Values.All(passed => passed) ? 0 : 1;
    }
}
