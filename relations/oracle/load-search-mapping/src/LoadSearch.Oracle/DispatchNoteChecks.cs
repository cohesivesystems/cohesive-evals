using System.Text.Json;
using LoadSearch.Application;
using Microsoft.Data.Sqlite;

namespace LoadSearch.Oracle;

static class DispatchNoteChecks
{
    public static async Task<int> RunAsync(string directory, bool baseline)
    {
        DatabaseRegionChecks.Seed(directory);
        var path = Path.Combine(directory, "operations.db");
        using (var connection = Connect(path, SqliteOpenMode.ReadWrite))
        using (var command = connection.CreateCommand())
        {
            command.CommandText =
                """
                ALTER TABLE loads ADD COLUMN lane TEXT NOT NULL DEFAULT 'yard';
                ALTER TABLE loads ADD COLUMN dispatch_note TEXT;
                UPDATE loads SET dispatch_note = 'prior note' WHERE id = 'Z';
                UPDATE loads SET dispatch_note = 'leave alone' WHERE id = 'D';
                """;
            command.ExecuteNonQuery();
        }

        var editor = new DatabaseLoadEditor(path);
        var before = Read(path);
        var target = before.Single(row => row.Id == "Z");
        var checks = new Dictionary<string, bool>(StringComparer.Ordinal);
        if (baseline)
        {
            var edited = await editor.EditAsync(new("Z", "loading", null));
            var expected = before.Select(row => row.Id == "Z" ? row with { Lane = "loading" } : row);
            checks["LSM-WRITE-000"] = edited && Read(path).SequenceEqual(expected);
        }
        else
        {
            const string note = "  Gate 4 — call 'Sam'  ";
            checks["LSM-WRITE-001"] = await editor.EditAsync(new("Z", "loading", note))
                && Read(path).Single(row => row.Id == "Z") == target with { Lane = "loading", Note = note };
            checks["LSM-WRITE-002"] = await editor.EditAsync(new("Z", "waiting", null))
                && Read(path).Single(row => row.Id == "Z") == target with { Lane = "waiting", Note = null };
            checks["LSM-WRITE-003"] = await editor.EditAsync(new("Z", "ready", ""))
                && Read(path).Single(row => row.Id == "Z") == target with { Lane = "ready", Note = "" };
            var after = Read(path);
            checks["LSM-WRITE-004"] = before.Where(row => row.Id != "Z").SequenceEqual(after.Where(row => row.Id != "Z"));
            checks["LSM-WRITE-005"] = !await editor.EditAsync(new("absent", "other", "no insert"))
                && Read(path).SequenceEqual(after);
        }

        Console.WriteLine(JsonSerializer.Serialize(checks));
        return checks.Values.All(passed => passed) ? 0 : 1;
    }

    sealed record StoredRow(string Id, string? CustomerId, string? EquipmentId, int Ordinal, string Lane, string? Note);

    static List<StoredRow> Read(string path)
    {
        using var connection = Connect(path, SqliteOpenMode.ReadOnly);
        using var command = connection.CreateCommand();
        command.CommandText = "SELECT id, customer_id, equipment_id, ordinal, lane, dispatch_note FROM loads ORDER BY id";
        using var reader = command.ExecuteReader();
        List<StoredRow> rows = [];
        while (reader.Read())
        {
            rows.Add(new(reader.GetString(0), Optional(1), Optional(2), reader.GetInt32(3), reader.GetString(4), Optional(5)));
        }
        return rows;

        string? Optional(int index) => reader.IsDBNull(index) ? null : reader.GetString(index);
    }

    static SqliteConnection Connect(string path, SqliteOpenMode mode)
    {
        var connection = new SqliteConnection(new SqliteConnectionStringBuilder
        {
            DataSource = path, Mode = mode, Pooling = false
        }.ToString());
        try
        {
            connection.Open();
            return connection;
        }
        catch
        {
            connection.Dispose();
            throw;
        }
    }
}
