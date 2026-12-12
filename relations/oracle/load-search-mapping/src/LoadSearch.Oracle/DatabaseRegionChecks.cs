using System.Text.Json;
using LoadSearch.Application;
using Microsoft.Data.Sqlite;

namespace LoadSearch.Oracle;

static class DatabaseRegionChecks
{
    public static int Run(string directory, bool baseline)
    {
        var operationsPath = Path.Combine(directory, "operations.db");
        var customersPath = Path.Combine(directory, "customers.db");
        Seed(directory);
        var database = new DatabaseLoadSearch(operationsPath, customersPath);

        var unfiltered = database.Search();
        List<LoadSearchStop> stops = [new("S1", 1), new("S8", 8)];
        var checks = new Dictionary<string, bool>(StringComparer.Ordinal)
        {
            ["LSM-REGION-001"] = Ids(unfiltered, "Z", "D", "B", "M", "N")
                && unfiltered.Results[0].CustomerName == "Acadia"
                && unfiltered.Results[0].EquipmentNumber == "777"
                && unfiltered.Results[0].EquipmentType == "Van"
                && unfiltered.Results[0].Stops is { } actualStops && actualStops.SequenceEqual(stops)
                && unfiltered.Results[2].EquipmentNumber is null
        };
        if (!baseline)
        {
            checks["LSM-REGION-002"] = Ids(database.Search("West"), "Z", "B", "N");
            checks["LSM-REGION-003"] = Ids(database.Search("East"), "D")
                && Ids(database.Search("west")) && Ids(database.Search(""));

            Execute(customersPath, "UPDATE customers SET region = 'East' WHERE id = 'A'");
            checks["LSM-REGION-004"] = Ids(database.Search("West"), "N")
                && Ids(database.Search("East"), "Z", "D", "B");

            Execute(customersPath, "DELETE FROM customers WHERE id = 'A'");
            var missing = database.Search("no-match");
            checks["LSM-REGION-005"] = !missing.Succeeded && missing.Results.Count == 0
                && missing.Failure == new LoadSearchFailure("missing-required-relation", "Customer", "A");
        }

        Console.WriteLine(JsonSerializer.Serialize(checks));
        return checks.Values.All(passed => passed) ? 0 : 1;
    }

    static bool Ids(LoadSearchOutcome value, params string[] ids) =>
        value.Succeeded && value.Failure is null && value.Results.Select(load => load.LoadId).SequenceEqual(ids);

    public static void Seed(string directory)
    {
        Execute(Path.Combine(directory, "operations.db"),
            """
            CREATE TABLE loads (id TEXT PRIMARY KEY, customer_id TEXT, equipment_id TEXT, ordinal INTEGER NOT NULL UNIQUE);
            CREATE TABLE equipment (id TEXT PRIMARY KEY, number TEXT NOT NULL, type TEXT);
            CREATE TABLE stops (id TEXT, load_id TEXT, sequence INTEGER NOT NULL, ordinal INTEGER NOT NULL UNIQUE,
                                PRIMARY KEY (load_id, id));
            INSERT INTO loads VALUES ('N', 'B', NULL, 5), ('Z', 'A', 'R', 1), ('M', 'C', NULL, 4),
                                     ('D', 'D', 'R', 2), ('B', 'A', NULL, 3);
            INSERT INTO equipment VALUES ('R', '777', 'Van');
            INSERT INTO stops VALUES ('S8', 'Z', 8, 1), ('S1', 'Z', 1, 2);
            """);
        Execute(Path.Combine(directory, "customers.db"),
            """
            CREATE TABLE customers (id TEXT PRIMARY KEY, name TEXT NOT NULL, region TEXT);
            INSERT INTO customers VALUES ('A', 'Acadia', 'West'), ('B', 'Barlow', 'West'),
                                         ('C', 'Cedar', NULL), ('D', 'Delta', 'East');
            """);
    }

    static void Execute(string path, string sql)
    {
        using var connection = new SqliteConnection(new SqliteConnectionStringBuilder
        {
            DataSource = path,
            Pooling = false
        }.ToString());
        connection.Open();
        using var command = connection.CreateCommand();
        command.CommandText = sql;
        command.ExecuteNonQuery();
    }
}
