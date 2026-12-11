using System.Text.Json;
using LoadSearch.Application;

namespace LoadSearch.Oracle;

static class EquipmentTypeChecks
{
    public static int Run()
    {
        var input = new LoadSearchInput(
            [
                new() { Id = "F6", CustomerId = "A", EquipmentId = "E6" },
                new() { Id = "F3", CustomerId = "B", EquipmentId = null },
                new() { Id = "F5", CustomerId = "B", EquipmentId = "E5" },
                new() { Id = "F2", CustomerId = "A", EquipmentId = "E2" }
            ],
            [new() { Id = "B", Name = "Barlow" }, new() { Id = "A", Name = "Acadia" }],
            [
                new() { Id = "E2", Number = "222", EquipmentType = "Dry Van" },
                new() { Id = "E5", Number = "555", EquipmentType = null },
                new() { Id = "E6", Number = "666", EquipmentType = "Refrigerated" }
            ]);

        var outcome = new LoadSearchService().Execute(input);
        var rows = outcome.Results;
        var valid = outcome.Succeeded && outcome.Failure is null && rows.Count == 4;
        var checks = new Dictionary<string, bool>(StringComparer.Ordinal)
        {
            ["LSM-TYPE-001"] = valid && rows[0].EquipmentType == "Refrigerated"
                && rows[3].EquipmentType == "Dry Van",
            ["LSM-TYPE-002"] = valid && rows[2].EquipmentType is null && rows[2].EquipmentNumber == "555",
            ["LSM-TYPE-003"] = valid && rows[1].EquipmentType is null && rows[1].EquipmentNumber is null,
            ["LSM-TYPE-004"] = valid && rows.Select(row => (row.LoadId, row.CustomerName, row.EquipmentNumber))
                .SequenceEqual<(string, string, string?)>(
                    [("F6", "Acadia", "666"), ("F3", "Barlow", null), ("F5", "Barlow", "555"), ("F2", "Acadia", "222")]),
            ["LSM-TYPE-005"] = valid && new CustomerLoadSummaryService().Summarize(rows).SequenceEqual(
                [new("F6", "Acadia"), new("F3", "Barlow"), new("F5", "Barlow"), new("F2", "Acadia")])
        };

        Console.WriteLine(JsonSerializer.Serialize(checks));
        return checks.Values.All(passed => passed) ? 0 : 1;
    }
}
